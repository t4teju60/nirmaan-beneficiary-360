import {
  BadRequestException,
  ForbiddenException,
  Body,
  Controller,
  Get,
  NotFoundException,
  Param,
  Post,
} from '@nestjs/common';
import { UseGuards } from '@nestjs/common';
import { Delete, Patch, Req } from '@nestjs/common';
import { RolesGuard, Roles } from '../../common/auth';
import { JwtAuthGuard } from '../../common/auth';
import { PrismaService } from '../../prisma.service';

type Condition = { field: string; op: string; value: unknown };

function check(actual: unknown, op: string, expected: unknown): boolean {
  if (actual === null || actual === undefined) return false;
  switch (op) {
    case 'eq':
      return String(actual).toLowerCase() === String(expected).toLowerCase();
    case 'gte':
      return Number(actual) >= Number(expected);
    case 'lte':
      return Number(actual) <= Number(expected);
    case 'in':
      return Array.isArray(expected) && expected.map(String).includes(String(actual));
    case 'contains':
      return String(actual).toLowerCase().includes(String(expected).toLowerCase());
    default:
      return false;
  }
}

@UseGuards(JwtAuthGuard)
@Controller('eligibility')
export class EligibilityController {
  constructor(private db: PrismaService) {}

  @Get('rules')
  listRules() {
    return this.db.eligibilityRule.findMany({ include: { program: true }, orderBy: [{ program: { sortOrder: 'asc' } }, { createdAt: 'asc' }] });
  }

  @Post('rules')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async createRule(@Body() body: { programId: string; name: string; description?: string; conditions: { all: Condition[] }; isActive?: boolean }) {
    if (!body.programId || !body.name?.trim() || !Array.isArray(body.conditions?.all) || !body.conditions.all.length) {
      throw new BadRequestException('Program, rule name and at least one condition are required');
    }
    const program = await this.db.program.findUnique({ where: { id: body.programId } });
    if (!program) throw new NotFoundException('Program not found');
    this.validateConditions(body.conditions.all);
    if (body.isActive !== false && await this.db.eligibilityRule.findFirst({ where: { programId: body.programId, isActive: true } })) {
      throw new BadRequestException('This program already has an active rule. Deactivate it before activating another rule.');
    }
    return this.db.eligibilityRule.create({ data: { programId: body.programId, name: body.name.trim(), description: body.description ?? '', conditions: body.conditions as any, isActive: body.isActive ?? true }, include: { program: true } });
  }

  @Patch('rules/:id')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async updateRule(@Param('id') id: string, @Body() body: { programId?: string; name?: string; description?: string; conditions?: { all: Condition[] }; isActive?: boolean }) {
    const existing = await this.db.eligibilityRule.findUnique({ where: { id } });
    if (!existing) throw new NotFoundException('Eligibility rule not found');
    if (body.conditions) {
      if (!Array.isArray(body.conditions.all) || !body.conditions.all.length) throw new BadRequestException('At least one condition is required');
      this.validateConditions(body.conditions.all);
    }
    const programId = body.programId ?? existing.programId;
    if ((body.isActive ?? existing.isActive) && await this.db.eligibilityRule.findFirst({ where: { programId, isActive: true, id: { not: id } } })) {
      throw new BadRequestException('This program already has another active rule. Deactivate it first.');
    }
    return this.db.eligibilityRule.update({ where: { id }, data: {
      ...(body.programId ? { programId: body.programId } : {}),
      ...(body.name !== undefined ? { name: body.name.trim() } : {}),
      ...(body.description !== undefined ? { description: body.description } : {}),
      ...(body.conditions ? { conditions: body.conditions as any } : {}),
      ...(body.isActive !== undefined ? { isActive: body.isActive } : {}),
    }, include: { program: true } });
  }

  @Delete('rules/:id')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async deleteRule(@Param('id') id: string) {
    const rule = await this.db.eligibilityRule.findUnique({ where: { id } });
    if (!rule) throw new NotFoundException('Eligibility rule not found');
    // Keep the rule for auditability; deletion from the UI deactivates it.
    await this.db.eligibilityRule.update({ where: { id }, data: { isActive: false } });
    return { deleted: true, id, archived: true };
  }

  private validateConditions(conditions: Condition[]) {
    const fields = ['age', 'completedProgram', 'educationLevel', 'location', 'gender', 'consentRecorded', 'guardianConsent', 'identityStatus'];
    const operators = ['eq', 'gte', 'lte', 'in', 'contains'];
    for (const condition of conditions) {
      if (!fields.includes(condition.field) || !operators.includes(condition.op) || condition.value === undefined || condition.value === null || condition.value === '') {
        throw new BadRequestException(`Invalid eligibility condition: ${JSON.stringify(condition)}`);
      }
      if (condition.op === 'in' && !Array.isArray(condition.value)) throw new BadRequestException('The "in" operator requires a comma-separated list of values');
    }
  }

  @Get('recommendations')
  async list(@Req() req: any) {
    const assigned = req.user?.role === 'CENTRAL_ADMIN' ? null : (await this.db.projectUser.findMany({ where: { userId: req.user.sub }, select: { projectId: true } })).map(x => x.projectId);
    return this.db.eligibilityResult.findMany({
      where: assigned === null ? {} : { projectId: { in: assigned } },
      include: { beneficiary: true, program: true, project: true },
      orderBy: { evaluatedAt: 'desc' },
    });
  }

  @Post('evaluate')
  async evaluate(@Body() body: { beneficiaryId: string; projectId?: string }, @Req() req: any) {
    if (!body?.beneficiaryId) throw new BadRequestException('beneficiaryId is required');

    if (req.user?.role !== 'CENTRAL_ADMIN' && !body.projectId) throw new ForbiddenException('Select your assigned project before evaluating eligibility');
    if (body.projectId && !await this.db.project.findUnique({ where: { id: body.projectId, isActive: true } })) throw new NotFoundException('Active project not found');
    if (body.projectId && req.user?.role !== 'CENTRAL_ADMIN' && !await this.db.projectUser.findUnique({ where: { projectId_userId: { projectId: body.projectId, userId: req.user.sub } } })) throw new ForbiddenException('You do not have access to this project');
    if (body.projectId && !await this.db.projectBeneficiary.findUnique({ where: { projectId_beneficiaryId: { projectId: body.projectId, beneficiaryId: body.beneficiaryId } } })) throw new BadRequestException('Add this beneficiary to the project before evaluating eligibility');
    const beneficiary = await this.db.beneficiary.findUnique({
      where: { id: body.beneficiaryId },
      include: { enrollments: { where: body.projectId ? { projectId: body.projectId } : undefined, include: { program: true } } },
    });
    if (!beneficiary) throw new NotFoundException('Beneficiary not found');

    const completed = beneficiary.enrollments
      .filter((e) => e.status === 'COMPLETED')
      .map((e) => e.program.code);
    const enrolledProgramIds = beneficiary.enrollments.map((e) => e.programId);
    const programs = await this.db.program.findMany({
      where: { isActive: true, id: { notIn: enrolledProgramIds }, ...(body.projectId ? { projectLinks: { some: { projectId: body.projectId } } } : {}) },
      include: { eligibilityRules: { where: { isActive: true } } },
    });

    for (const program of programs) {
      const rule = program.eligibilityRules[0];
      if (!rule) continue;

      const conditions = ((rule.conditions as any)?.all ?? []) as Condition[];
      if (!conditions.length) continue;

      const matched = conditions.filter((condition) => {
        if (condition.field === 'completedProgram') {
          return completed.includes(String(condition.value));
        }
        const actual =
          condition.field === 'age'
            ? beneficiary.dateOfBirth
              ? Math.floor(
                  (Date.now() - new Date(beneficiary.dateOfBirth).getTime()) /
                    31557600000,
                )
              : null
            : (beneficiary as any)[condition.field];
        return check(actual, condition.op, condition.value);
      });
      const missing = conditions.filter((condition) => !matched.includes(condition));
      const isEligible = matched.length === conditions.length;

      // Reuse an open recommendation. An INCOMPLETE result is refreshed on every
      // evaluation and becomes PENDING when all criteria are subsequently met.
      const existing = await this.db.eligibilityResult.findFirst({
        where: {
          beneficiaryId: beneficiary.id,
          programId: program.id,
          projectId: body.projectId ?? null,
          status: { in: ['PENDING', 'APPROVED', 'INCOMPLETE'] },
        },
        orderBy: { evaluatedAt: 'desc' },
      });

      if (existing?.status === 'APPROVED') continue;

      const nextStatus = isEligible ? 'PENDING' : 'INCOMPLETE';
      const explanation = isEligible
        ? `Matched all ${conditions.length} configured eligibility criteria for ${program.name}. Human review is required before enrollment.`
        : `Matched ${matched.length} of ${conditions.length} criteria for ${program.name}. Missing or unmet criteria require follow-up; this is not an automatic rejection.`;

      if (existing) {
        const changed = existing.status !== nextStatus;
        const updated = await this.db.eligibilityResult.update({
          where: { id: existing.id },
          data: {
            status: nextStatus,
            matchedConditions: matched as any,
            missingConditions: missing as any,
            explanation,
            evaluatedAt: new Date(),
          },
        });
        if (changed && nextStatus === 'PENDING') {
          await this.db.journeyEvent.create({
            data: {
              beneficiaryId: beneficiary.id,
              type: 'ELIGIBILITY_EVALUATED',
              title: `${program.name} eligibility criteria now met`,
              description: 'Recommendation moved to pending human review after reevaluation.',
              metadata: { recommendationId: updated.id, projectId: body.projectId ?? null },
            },
          });
        }
      } else {
        const created = await this.db.eligibilityResult.create({
          data: {
            beneficiaryId: beneficiary.id,
            programId: program.id,
            projectId: body.projectId ?? null,
            status: nextStatus,
            matchedConditions: matched as any,
            missingConditions: missing as any,
            explanation,
          },
        });
        if (isEligible) {
          await this.db.journeyEvent.create({
            data: {
              beneficiaryId: beneficiary.id,
              type: 'ELIGIBILITY_EVALUATED',
              title: `Potentially eligible for ${program.name}`,
              description: 'Recommendation created and awaiting human review.',
              metadata: { recommendationId: created.id, projectId: body.projectId ?? null },
            },
          });
        }
      }
    }

    // Return the beneficiary's current recommendations, including pre-existing
    // ones, so the profile never reports "zero" merely because one already exists.
    const recommendations = await this.db.eligibilityResult.findMany({
      where: { beneficiaryId: beneficiary.id, projectId: body.projectId ?? null },
      include: { program: true, project: true },
      orderBy: { evaluatedAt: 'desc' },
    });
    return { beneficiaryId: beneficiary.id, projectId: body.projectId ?? null, completedPrograms: completed, recommendations };
  }

  @Post(':id/decision')
  async decide(
    @Param('id') id: string,
    @Body() body: { decision: 'APPROVED' | 'REJECTED'; reason?: string },
    @Req() req: any,
  ) {
    if (!['APPROVED', 'REJECTED'].includes(body?.decision)) {
      throw new BadRequestException('Decision must be APPROVED or REJECTED');
    }

    const recommendation = await this.db.eligibilityResult.findUnique({
      where: { id },
      include: { beneficiary: true, program: true, project: true },
    });
    if (!recommendation) throw new NotFoundException('Recommendation not found');
    if (req.user?.role !== 'CENTRAL_ADMIN' && (!recommendation.projectId || !await this.db.projectUser.findUnique({ where: { projectId_userId: { projectId: recommendation.projectId, userId: req.user.sub } } }))) throw new ForbiddenException('You do not have access to this project recommendation');
    if (recommendation.status !== 'PENDING') {
      throw new BadRequestException('Only pending recommendations can be reviewed');
    }

    return this.db.$transaction(async (tx) => {
      const updated = await tx.eligibilityResult.update({
        where: { id },
        data: {
          status: body.decision,
          reviewedAt: new Date(),
          explanation: `${recommendation.explanation} Review: ${body.decision}. ${body.reason ?? ''}`,
        },
        include: { beneficiary: true, program: true },
      });
      await tx.journeyEvent.create({
        data: {
          beneficiaryId: recommendation.beneficiaryId,
          type:
            body.decision === 'APPROVED'
              ? 'RECOMMENDATION_APPROVED'
              : 'RECOMMENDATION_REJECTED',
          title: `${recommendation.program.name} recommendation ${body.decision.toLowerCase()}`,
          description: body.reason || 'Decision recorded by the program team.',
          metadata: { recommendationId: recommendation.id, decision: body.decision, projectId: recommendation.projectId ?? null, projectName: recommendation.project?.name ?? null },
        },
      });
      return updated;
    });
  }

  @Post(':id/enroll')
  async enroll(@Param('id') id: string, @Req() req: any) {
    const recommendation = await this.db.eligibilityResult.findUnique({
      where: { id },
      include: {
        program: true,
        project: true,
        beneficiary: { include: { enrollments: { include: { program: true } } } },
      },
    });
    if (!recommendation) throw new NotFoundException('Recommendation not found');
    if (req.user?.role !== 'CENTRAL_ADMIN' && (!recommendation.projectId || !await this.db.projectUser.findUnique({ where: { projectId_userId: { projectId: recommendation.projectId, userId: req.user.sub } } }))) throw new ForbiddenException('You do not have access to this project recommendation');
    if (recommendation.status !== 'APPROVED') {
      throw new BadRequestException('Recommendation must be approved before enrollment');
    }
    if (recommendation.beneficiary.enrollments.some((e) => e.programId === recommendation.programId && e.projectId === (recommendation.projectId ?? null))) {
      throw new BadRequestException('Beneficiary is already enrolled in this program.');
    }
    if (
      recommendation.program.code === 'IMPACT_HIRING' &&
      !recommendation.beneficiary.enrollments.some(
        (e) => e.program.code === 'SKILL_DEVELOPMENT' && e.projectId === (recommendation.projectId ?? null) && e.status === 'COMPLETED',
      )
    ) {
      throw new BadRequestException('Complete Skill Development before Impact Hiring enrollment.');
    }

    return this.db.$transaction(async (tx) => {
      const enrollment = await tx.enrollment.create({
        data: {
          beneficiaryId: recommendation.beneficiaryId,
          programId: recommendation.programId,
          projectId: recommendation.projectId ?? undefined,
          status: 'ENROLLED',
          programData: {},
        },
        include: { program: true, project: true },
      });
      if (recommendation.projectId) await tx.projectBeneficiary.upsert({ where: { projectId_beneficiaryId: { projectId: recommendation.projectId, beneficiaryId: recommendation.beneficiaryId } }, update: {}, create: { projectId: recommendation.projectId, beneficiaryId: recommendation.beneficiaryId } });
      await tx.eligibilityResult.update({
        where: { id },
        data: { status: 'ENROLLED' },
      });
      await tx.journeyEvent.create({
        data: {
          beneficiaryId: recommendation.beneficiaryId,
          enrollmentId: enrollment.id,
          type: 'ENROLLED',
          title: `Promoted to ${recommendation.program.name}`,
          description: 'Enrollment completed after human approval of the eligibility recommendation.',
          metadata: { recommendationId: recommendation.id, programCode: recommendation.program.code, projectId: recommendation.projectId ?? null, projectName: recommendation.project?.name ?? null },
        },
      });
      return enrollment;
    });
  }
}
