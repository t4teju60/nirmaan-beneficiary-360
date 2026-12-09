import { BadRequestException, Body, Controller, Delete, ForbiddenException, Get, NotFoundException, Param, Patch, Post, Req, UseGuards } from '@nestjs/common';
import { JwtAuthGuard, RolesGuard, Roles } from '../../common/auth';
import { PrismaService } from '../../prisma.service';

@UseGuards(JwtAuthGuard)
@Controller('projects')
export class ProjectsController {
  constructor(private db: PrismaService) {}

  @Get()
  list(@Req() req: any) {
    return this.db.project.findMany({
      where: req.user?.role === 'CENTRAL_ADMIN' ? {} : { userAssignments: { some: { userId: req.user.sub } } },
      include: {
        programLinks: { include: { program: true }, orderBy: { sortOrder: 'asc' } },
        _count: { select: { beneficiaries: true, enrollments: true, userAssignments: true } },
        userAssignments: { include: { user: { select: { id: true, name: true, email: true, role: true } } } },
      },
      orderBy: [{ isActive: 'desc' }, { name: 'asc' }],
    });
  }

  @Post()
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async create(@Body() body: { code: string; name: string; description?: string; programIds?: string[] }, @Req() req: any) {
    const code = String(body.code ?? '').trim().toUpperCase().replace(/[^A-Z0-9_-]/g, '_');
    if (!code || !body.name?.trim()) throw new BadRequestException('Project code and name are required');
    if (await this.db.project.findUnique({ where: { code } })) throw new BadRequestException('Project code already exists');
    const ids = [...new Set(body.programIds ?? [])];
    if (ids.length) {
      const count = await this.db.program.count({ where: { id: { in: ids }, isActive: true } });
      if (count !== ids.length) throw new BadRequestException('One or more selected interventions are invalid or inactive');
    }
    return this.db.$transaction(async tx => {
      const project = await tx.project.create({
        data: { code, name: body.name.trim(), description: body.description ?? '', programLinks: { create: ids.map((programId, index) => ({ programId, sortOrder: (index + 1) * 10 })) } },
        include: { programLinks: { include: { program: true }, orderBy: { sortOrder: 'asc' } }, _count: { select: { beneficiaries: true, enrollments: true } } },
      });
      if (req.user?.role !== 'CENTRAL_ADMIN') await tx.projectUser.create({ data: { projectId: project.id, userId: req.user.sub } });
      return project;
    });
  }

  @Patch(':id')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async update(@Param('id') id: string, @Body() body: { name?: string; description?: string; isActive?: boolean; programIds?: string[] }, @Req() req: any) {
    await this.assertProjectAccess(id, req.user);
    const existing = await this.db.project.findUnique({ where: { id } });
    if (!existing) throw new NotFoundException('Project not found');
    const data: any = {
      ...(body.name !== undefined ? { name: body.name.trim() } : {}),
      ...(body.description !== undefined ? { description: body.description } : {}),
      ...(body.isActive !== undefined ? { isActive: body.isActive } : {}),
    };
    if (body.programIds) {
      const ids = [...new Set(body.programIds)];
      const count = await this.db.program.count({ where: { id: { in: ids }, isActive: true } });
      if (count !== ids.length) throw new BadRequestException('One or more selected interventions are invalid or inactive');
      await this.db.$transaction([
        this.db.projectProgram.deleteMany({ where: { projectId: id } }),
        ...ids.map((programId, index) => this.db.projectProgram.create({ data: { projectId: id, programId, sortOrder: (index + 1) * 10 } })),
      ]);
    }
    return this.db.project.update({ where: { id }, data, include: { programLinks: { include: { program: true }, orderBy: { sortOrder: 'asc' } }, _count: { select: { beneficiaries: true, enrollments: true } } } });
  }

  @Delete(':id')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async archive(@Param('id') id: string, @Req() req: any) {
    await this.assertProjectAccess(id, req.user);
    const project = await this.db.project.findUnique({ where: { id }, include: { _count: { select: { beneficiaries: true, enrollments: true } } } });
    if (!project) throw new NotFoundException('Project not found');
    if (project._count.beneficiaries || project._count.enrollments) return this.db.project.update({ where: { id }, data: { isActive: false } });
    await this.db.project.delete({ where: { id } });
    return { deleted: true, id };
  }


  @Get('users')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  listUsers() {
    return this.db.user.findMany({ select: { id: true, name: true, email: true, role: true }, orderBy: { name: 'asc' } });
  }

  @Post(':id/users')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async assignUser(@Param('id') id: string, @Body() body: { userId: string }, @Req() req: any) {
    await this.assertProjectAccess(id, req.user);
    const [project, user] = await Promise.all([this.db.project.findUnique({ where: { id } }), this.db.user.findUnique({ where: { id: body.userId } })]);
    if (!project || !user) throw new NotFoundException('Project or user not found');
    return this.db.projectUser.upsert({ where: { projectId_userId: { projectId: id, userId: body.userId } }, update: {}, create: { projectId: id, userId: body.userId }, include: { user: { select: { id: true, name: true, email: true, role: true } } } });
  }

  @Delete(':id/users/:userId')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async unassignUser(@Param('id') id: string, @Param('userId') userId: string, @Req() req: any) {
    await this.assertProjectAccess(id, req.user);
    await this.db.projectUser.deleteMany({ where: { projectId: id, userId } });
    return { removed: true, projectId: id, userId };
  }

  @Get(':id/beneficiaries')
  async beneficiaries(@Param('id') id: string, @Req() req: any) {
    await this.assertProjectAccess(id, req.user);
    const project = await this.db.project.findUnique({ where: { id } });
    if (!project) throw new NotFoundException('Project not found');
    const memberships = await this.db.projectBeneficiary.findMany({
      where: { projectId: id },
      include: { beneficiary: { include: { enrollments: { where: { projectId: id }, include: { program: true } } } } },
      orderBy: { assignedAt: 'desc' },
    });
    return memberships.map(m => ({ ...m.beneficiary, projectAssignedAt: m.assignedAt, projectNotes: m.notes }));
  }

  @Post(':id/beneficiaries')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER', 'FIELD_OFFICER')
  async addBeneficiary(@Param('id') id: string, @Body() body: { beneficiaryId: string; notes?: string }, @Req() req: any) {
    await this.assertProjectAccess(id, req.user);
    const [project, beneficiary] = await Promise.all([
      this.db.project.findUnique({ where: { id } }),
      this.db.beneficiary.findUnique({ where: { id: body.beneficiaryId } }),
    ]);
    if (!project || !beneficiary) throw new NotFoundException('Project or beneficiary not found');
    if (!project.isActive) throw new BadRequestException('Cannot add beneficiaries to an archived project');
    return this.db.$transaction(async tx => {
      const existing = await tx.projectBeneficiary.findUnique({ where: { projectId_beneficiaryId: { projectId: id, beneficiaryId: body.beneficiaryId } } });
      const membership = await tx.projectBeneficiary.upsert({
        where: { projectId_beneficiaryId: { projectId: id, beneficiaryId: body.beneficiaryId } },
        update: { notes: body.notes },
        create: { projectId: id, beneficiaryId: body.beneficiaryId, notes: body.notes },
        include: { beneficiary: true, project: true },
      });
      if (!existing) await tx.journeyEvent.create({ data: { beneficiaryId: body.beneficiaryId, type: 'MILESTONE_RECORDED', title: `Added to project ${project.name}`, description: 'Beneficiary added to this project roster.', metadata: { projectId: id, projectName: project.name } } });
      return membership;
    });
  }

  private async assertProjectAccess(projectId: string, user: any) {
    if (user?.role === 'CENTRAL_ADMIN') return;
    const assignment = await this.db.projectUser.findUnique({ where: { projectId_userId: { projectId, userId: user?.sub } } });
    if (!assignment) throw new ForbiddenException('You do not have access to this project');
  }
}
